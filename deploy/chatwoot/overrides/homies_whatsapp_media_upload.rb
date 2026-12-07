# frozen_string_literal: true

# Homies, 7 Dec 2026: a staff attachment goes to WhatsApp by upload, not by a link WhatsApp must fetch.
#
# WHY. Chatwoot 4.16 sends an attachment as {"link": <its download URL>}, and Meta downloads the file from
# chat.srv1879140.hstgr.cloud. Since 6 Dec Meta has fetched none: Or's PDF in #169 (msg 4887, 7 Dec)
# failed with 131053 "Your server hosting media content did not respond back in time", and no request
# ever reached Rails, although the link answers in 0.1 s. Nothing on the box blocks it (no ban list, no
# firewall rule, a plain Traefik). Meta's own upload needs no fetch: the file goes to /<phone id>/media,
# and the message carries the id Meta returns.
#
# HOW. Prepended to Whatsapp::Providers::WhatsappCloudService#build_attachment_content. Chatwoot builds
# the attachment's content as before (caption, document file name, voice flag), then the link is swapped
# for the uploaded file's id. When the upload fails for any reason the link stays, as before.
#
# WHERE. Mounted read-only into the sidekiq container only (deploy/chatwoot/docker-compose.override.yml):
# SendReplyJob sends from there. Deployed by scripts/chatwoot_media_upload.py, which also tests it.
require 'json'
require 'net/http'

module HomiesWhatsappMediaUpload
  UPLOAD_OPEN_TIMEOUT = 10
  UPLOAD_READ_TIMEOUT = 90

  private

  def build_attachment_content(type, attachment, message)
    content = super
    media_id = homies_upload_media(attachment)
    if media_id
      content.delete('link')
      content['id'] = media_id
    end
    content
  end

  def homies_upload_media(attachment)
    return nil unless attachment&.file&.attached?

    blob = attachment.file.blob
    uri = URI("#{phone_id_path('v24.0')}/media")
    blob.open do |file|
      request = Net::HTTP::Post.new(uri)
      request['Authorization'] = "Bearer #{whatsapp_channel.provider_config['api_key']}"
      request.set_form(
        [
          ['messaging_product', 'whatsapp'],
          ['type', blob.content_type.to_s],
          ['file', file, { filename: "file#{blob.filename.extension_with_delimiter}", content_type: blob.content_type.to_s }]
        ],
        'multipart/form-data'
      )
      response = Net::HTTP.start(uri.host, uri.port, use_ssl: uri.scheme == 'https',
                                                     open_timeout: UPLOAD_OPEN_TIMEOUT,
                                                     read_timeout: UPLOAD_READ_TIMEOUT) do |http|
        http.request(request)
      end
      body = begin
        JSON.parse(response.body.to_s)
      rescue JSON::ParserError
        {}
      end
      body = {} unless body.is_a?(Hash)
      if response.is_a?(Net::HTTPSuccess) && body['id'].present?
        Rails.logger.info("[homies media upload] blob #{blob.id}, #{blob.byte_size} bytes, #{blob.content_type}: uploaded")
        return body['id']
      end

      Rails.logger.error("[homies media upload] blob #{blob.id}: HTTP #{response.code} " \
                         "#{body.dig('error', 'message').to_s[0, 200]}; the link stays")
      nil
    end
  rescue StandardError => e
    Rails.logger.error("[homies media upload] #{e.class}: #{e.message.to_s[0, 200]}; the link stays")
    nil
  end
end

Rails.application.config.after_initialize do
  Whatsapp::Providers::WhatsappCloudService.prepend(HomiesWhatsappMediaUpload)
  Rails.logger.info('[homies media upload] on: WhatsApp attachments are uploaded to Meta before sending')
end
